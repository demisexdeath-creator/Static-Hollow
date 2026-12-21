package io.maxbuddy.phone

import android.net.Uri
import android.webkit.JavascriptInterface
import android.webkit.WebView
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import org.json.JSONException
import org.json.JSONObject
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * window.MaxPhone in the page (see BRIDGE_V2.md). Only answers while the WebView's main frame shows a page
 * from the paired PC's address (MainActivity.bridgeAllowed); from anywhere else every call does nothing.
 *
 * v2 (MainActivity uses it whenever WebView supports WEB_MESSAGE_LISTENER): a message listener that WebView
 * only puts into frames from the PC's origin; messages from iframes are ignored too. Runs on the main thread.
 * Legacy (very old WebView): the @JavascriptInterface methods below, which run on the WebView's own
 * background thread, so UI work is handed to the main thread.
 */
class MaxBridge(private val activity: MainActivity) : WebViewCompat.WebMessageListener {
    private val app = activity.applicationContext

    private fun ok(): Boolean = activity.bridgeAllowed()

    // ---- v2: MaxPhone.postMessage(JSON.stringify({op: ...}))

    override fun onPostMessage(
        view: WebView,
        message: WebMessageCompat,
        sourceOrigin: Uri,
        isMainFrame: Boolean,
        replyProxy: JavaScriptReplyProxy
    ) {
        // Only the PC's own page: the main frame (never an iframe), from the PC's origin, while it's on screen.
        if (!isMainFrame || !activity.isPc(sourceOrigin) || !ok()) return
        val data: String? = try {
            message.data
        } catch (e: IllegalStateException) {
            null   // not a string message
        }
        if (data == null) return
        val m = try {
            JSONObject(data)
        } catch (e: JSONException) {
            return
        }
        when (m.optString("op")) {
            "hello" -> replyProxy.postMessage(
                JSONObject()
                    .put("type", "hello")
                    .put("token", Prefs.token(app, activity.address) ?: "")
                    .put("address", activity.address)
                    .put("version", 2)
                    .toString()
            )
            "setToken" -> Prefs.setToken(app, activity.address, if (m.isNull("token")) "" else m.optString("token"))
            "changeAddress" -> activity.openSetup()
            "startRecording" -> activity.startVoice()
            "stopRecording" -> activity.stopVoice(m.optBoolean("send", false))
            "scheduleReminders" -> {
                val json = when (val j = m.opt("json")) {
                    is String -> j
                    is JSONObject -> j.toString()
                    else -> null
                }
                if (json != null) WORK.execute { Reminders.schedule(app, json) }   // disk + AlarmManager: off the UI
            }
            "notify" -> {
                val title = if (m.isNull("title")) null else m.optString("title")
                val text = if (m.isNull("text")) "" else m.optString("text")
                val reply = JSONObject()
                    .put("type", "notify")
                    .put("id", m.opt("id") ?: JSONObject.NULL)
                if (text.isBlank()) {
                    reply.put("ok", false).put("reason", "empty")
                } else if (post(title, text)) {
                    reply.put("ok", true)
                } else {
                    reply.put("ok", false).put("reason", "off")
                }
                replyProxy.postMessage(reply.toString())
            }
            "vibrate" -> {
                val ms = m.optLong("ms", 0L)
                if (ms > 0L) Notify.vibrate(app, ms)
            }
        }
    }

    // ---- legacy: window.MaxPhone.getToken() etc. (WebView without WEB_MESSAGE_LISTENER)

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
        post(title, text)
    }

    @JavascriptInterface
    fun vibrate(ms: Int) {
        if (ok()) Notify.vibrate(app, ms.toLong())
    }

    // ---- shared

    /**
     * Shows the page's notification. False if Android won't show it (notifications off for Max): then, if the
     * user is looking at the app, ask for the permission again or open Max's notification settings.
     */
    private fun post(title: String?, text: String): Boolean {
        // A reminder the phone's own alarm also shows: same number, same channel, so it shows once.
        val id = Reminders.notificationIdFor(app, text)
        val channel = if (id != null) Notify.CH_REMINDERS else Notify.CH_MAX
        if (!Notify.canPost(app, channel)) {
            activity.runOnUiThread { activity.fixNotifications() }
            return false
        }
        val shownTitle = title?.ifBlank { null } ?: "Max"
        return if (id != null) {
            Notify.show(app, shownTitle, text, channel, id, quietIfShowing = true)
        } else {
            Notify.show(app, shownTitle, text)
        }
    }

    companion object {
        /** The page's name for the bridge: window.MaxPhone. */
        const val NAME = "MaxPhone"

        /** Small disk/IPC jobs from the v2 listener (which runs on the main thread). Never shut down. */
        private val WORK: ExecutorService = Executors.newSingleThreadExecutor()
    }
}
