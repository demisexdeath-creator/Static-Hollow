package io.maxbuddy.phone

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.View
import android.view.ViewGroup
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.Lifecycle
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/** The phone page, loaded from Max's PC, plus the native bits it can't do itself. */
class MainActivity : AppCompatActivity() {
    /** "host:port" of the paired PC. Read by the JS bridge from its own thread. */
    @Volatile
    var address: String = ""
        private set

    @Volatile
    private var currentUrl: String? = null

    private lateinit var web: WebView
    private lateinit var offline: View
    private lateinit var retry: Button
    private var mainFrameFailed = false
    private var webGone = false
    /** True: the page talks to us through the origin-scoped message listener (bridge v2), not addJavascriptInterface. */
    private var bridgeV2 = false
    private val recorder by lazy { Recorder(cacheDir) }

    // the mic permission dialog can still be open when the page says "stop recording"
    private var waitingForMicPermission = false
    private var stoppedWhileWaiting = false

    // shouldShowRequestPermissionRationale(POST_NOTIFICATIONS) just before the last request (see onNotificationPermissionResult)
    private var notificationRationaleBefore = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val saved = Prefs.address(this)
        if (saved == null) {
            openSetup()
            return
        }
        address = saved
        setContentView(R.layout.activity_main)

        val root = findViewById<View>(R.id.main_root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            v.setPadding(bars.left, bars.top, bars.right, maxOf(bars.bottom, ime.bottom))
            WindowInsetsCompat.CONSUMED
        }

        web = findViewById(R.id.web)
        offline = findViewById(R.id.offline)
        retry = findViewById(R.id.retry)
        findViewById<TextView>(R.id.offline_body).text = getString(R.string.offline_body) + "\n\n" + address
        retry.setOnClickListener { loadHome() }
        findViewById<Button>(R.id.change_address).setOnClickListener { openSetup(offline = true) }
        setUpWebView()

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (offline.visibility != View.VISIBLE && web.canGoBack()) {
                    web.goBack()
                } else {
                    // Let the system handle this one Back (leave the app). Turn ourselves back on afterwards:
                    // on 12+ the activity isn't finished (the task just moves back), and when the user returns,
                    // Back has to go back inside the page again.
                    isEnabled = false
                    onBackPressedDispatcher.onBackPressed()
                    isEnabled = true
                }
            }
        })

        Notify.ensureChannels(this)
        Reminders.armSync(this)
        askForNotifications()
        loadHome()
    }

    /**
     * singleTask: the launcher icon, `am start` or a notification came back to this screen. Keep the page (and
     * the chat in it) as it is, unless the saved PC changed (or was forgotten) meanwhile: then start over for it.
     */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (!::web.isInitialized || webGone || isFinishing) return
        if (Prefs.address(this) != address) recreate()
    }

    @SuppressLint("SetJavaScriptEnabled", "JavascriptInterface")
    private fun setUpWebView() {
        // Test builds only (the debug APK): lets the emulator test read the page. Never on in the APK you install.
        if ((applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) != 0) WebView.setWebContentsDebuggingEnabled(true)
        val s = web.settings
        s.javaScriptEnabled = true
        s.domStorageEnabled = true
        s.mediaPlaybackRequiresUserGesture = false
        s.setSupportZoom(false)
        s.userAgentString = s.userAgentString + " MaxPhone/" + appVersion()
        web.setBackgroundColor(ContextCompat.getColor(this, R.color.bg))

        // window.MaxPhone (BRIDGE_V2.md). v2: WebView only puts it into frames from the PC's origin, and the
        // bridge also ignores iframes. Very old WebViews: the old addJavascriptInterface bridge ("legacy mode").
        // Either way, before the first loadUrl.
        val bridge = MaxBridge(this)
        bridgeV2 = false
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            try {
                WebViewCompat.addWebMessageListener(web, MaxBridge.NAME, setOf("http://$address"), bridge)
                bridgeV2 = true
            } catch (e: IllegalArgumentException) {
                // the address can't be written as an origin rule: fall back to the legacy bridge
            }
        }
        if (!bridgeV2) web.addJavascriptInterface(bridge, MaxBridge.NAME)

        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val uri = request.url
                val scheme = uri.scheme?.lowercase() ?: return false
                if (scheme in setOf("about", "data", "blob", "javascript")) return false
                if (isPc(uri)) return false
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, uri))   // other websites open in the browser
                } catch (e: ActivityNotFoundException) {
                    // nothing can open it
                }
                return true
            }

            override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) {
                currentUrl = url
            }

            override fun onPageFinished(view: WebView, url: String?) {
                currentUrl = url
                if (!mainFrameFailed) showWeb()
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (request.isForMainFrame) {
                    mainFrameFailed = true
                    showOffline()
                }
            }

            // Android can stop the page's process to free memory (often while the app is in the background).
            // Without this the whole app would close; instead, start the screen again.
            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                if (view === web && !webGone) {
                    webGone = true
                    (web.parent as? ViewGroup)?.removeView(web)
                    web.destroy()
                    recreate()
                }
                return true
            }

            override fun onReceivedHttpError(
                view: WebView, request: WebResourceRequest, errorResponse: WebResourceResponse
            ) {
                if (request.isForMainFrame && errorResponse.statusCode >= 500) {
                    mainFrameFailed = true
                    showOffline()
                }
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) {
                request.deny()   // the mic goes through MaxPhone.startRecording instead
            }
        }
    }

    private fun appVersion(): String = try {
        packageManager.getPackageInfo(packageName, 0).versionName ?: "1"
    } catch (e: PackageManager.NameNotFoundException) {
        "1"
    }

    /** Is this URL (or origin) on the paired PC: http, same host, same port? */
    fun isPc(uri: Uri): Boolean {
        val scheme = uri.scheme?.lowercase()
        if (scheme != "http") return false
        val host = uri.host?.lowercase() ?: return false
        val port = if (uri.port == -1) 80 else uri.port
        return "$host:$port" == address
    }

    /** True while the page on screen comes from the paired PC. Safe to call from any thread. */
    fun bridgeAllowed(): Boolean {
        val url = currentUrl ?: return false
        return try {
            isPc(Uri.parse(url))
        } catch (e: RuntimeException) {
            false
        }
    }

    private fun loadHome() {
        mainFrameFailed = false
        val url = "http://$address/"
        currentUrl = url
        // Keep what's on screen until the load is decided: onPageFinished -> showWeb(), an error -> showOffline().
        // (Showing the WebView now would show its raw "Webpage not available" page from the last failure.)
        retry.isEnabled = false
        retry.setText(R.string.offline_retrying)
        web.loadUrl(url)
    }

    private fun showWeb() {
        offline.visibility = View.GONE
        web.visibility = View.VISIBLE
    }

    private fun showOffline() {
        web.visibility = View.INVISIBLE
        offline.visibility = View.VISIBLE
        retry.isEnabled = true
        retry.setText(R.string.offline_retry)
    }

    /** offline: opened from the "PC isn't answering" screen, so the setup screen says why. */
    fun openSetup(offline: Boolean = false) {
        startActivity(
            Intent(this, SetupActivity::class.java)
                .putExtra(SetupActivity.EXTRA_CHANGE, true)
                .putExtra(SetupActivity.EXTRA_OFFLINE, offline)
        )
        finish()
    }

    // ---- notifications (13+ needs a permission)

    private fun askForNotifications() {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED &&
            !Prefs.asked(this, "notifications")
        ) {
            requestNotificationPermission()
        }
    }

    private fun requestNotificationPermission() {
        if (Build.VERSION.SDK_INT < 33) return
        notificationRationaleBefore =
            ActivityCompat.shouldShowRequestPermissionRationale(this, Manifest.permission.POST_NOTIFICATIONS)
        ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIFICATIONS)
    }

    /**
     * The page wanted to show a notification, but notifications are off for Max. If the user is looking at the app
     * (e.g. "Test a notification"), ask for the permission while Android still lets us, else open Max's
     * notification settings. In the background (a reminder going off) nothing pops up.
     */
    fun fixNotifications() {
        if (isFinishing || isDestroyed || !lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) return
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED &&
            (ActivityCompat.shouldShowRequestPermissionRationale(this, Manifest.permission.POST_NOTIFICATIONS) ||
                !Prefs.asked(this, "notifications"))
        ) {
            requestNotificationPermission()
            return
        }
        try {
            startActivity(
                Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName)
            )
        } catch (e: ActivityNotFoundException) {
            // no settings screen for it on this phone
        }
    }

    private fun onNotificationPermissionResult(grantResults: IntArray) {
        if (Build.VERSION.SDK_INT < 33 || grantResults.isEmpty()) return   // empty: the request was interrupted
        val granted = grantResults[0] == PackageManager.PERMISSION_GRANTED
        val rationaleNow = ActivityCompat.shouldShowRequestPermissionRationale(this, Manifest.permission.POST_NOTIFICATIONS)
        // Only a real answer counts as "asked" (so it isn't asked again at every start). A first "Don't allow"
        // turns the rationale flag on; a second one turns it off again, but then it was on before we asked.
        // Dismissing the dialog (Back, a tap outside) changes neither: still undecided, so it's asked again.
        if (granted || rationaleNow || notificationRationaleBefore) Prefs.setAsked(this, "notifications")
    }

    // ---- voice: the page holds a button, we record natively and send the WAV to the PC

    fun startVoice() {
        stoppedWhileWaiting = false
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            waitingForMicPermission = true
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.RECORD_AUDIO), REQ_MIC)
            return
        }
        if (!recorder.start()) voiceResult(error("couldn't start the mic"))
    }

    fun stopVoice(sendAudio: Boolean) {
        if (waitingForMicPermission) {
            stoppedWhileWaiting = true
            return
        }
        if (!recorder.isRecording) {
            voiceResult(error("not recording"))
            return
        }
        val rec = recorder
        MIC.execute {   // stop the mic now, never queued behind an upload
            val file = rec.stop()
            if (file == null) voiceResult("{\"text\":\"\"}") else NET.execute { upload(file, sendAudio) }
        }
    }

    private fun upload(file: File, sendAudio: Boolean) {
        val token = Prefs.token(this, address)
        if (token == null) {
            file.delete()
            voiceResult(error("unpaired"))
            return
        }
        val url = "http://$address/api/voice?audio=" + (if (sendAudio) "1" else "0")
        val result = try {
            val r = Net.postFile(url, token, "audio/wav", file, 5000, 120_000)
            val body = r.body.trim()
            if (body.startsWith("{")) body else error("the PC answered ${r.code}")
        } catch (e: IOException) {
            error("couldn't reach the PC")
        } finally {
            file.delete()
        }
        voiceResult(result)
    }

    private fun error(message: String): String = JSONObject().put("error", message).toString()

    /** Hands the result to window.maxVoiceResult(jsonString) in the page. */
    private fun voiceResult(json: String) {
        runOnUiThread {
            if (!isFinishing && !isDestroyed && ::web.isInitialized && !webGone) {
                web.evaluateJavascript(
                    "window.maxVoiceResult && window.maxVoiceResult(" + JSONObject.quote(json) + ")", null
                )
            }
        }
    }

    @Deprecated("Still the simplest way to hear back from requestPermissions in an AppCompatActivity")
    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_NOTIFICATIONS) {
            onNotificationPermissionResult(grantResults)
            return
        }
        if (requestCode != REQ_MIC) return
        val granted = grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED
        val released = stoppedWhileWaiting
        waitingForMicPermission = false
        stoppedWhileWaiting = false
        if (!granted) {
            // After the second "Don't allow" (or "Don't ask again") Android answers "denied" without asking:
            // then only Settings can turn the mic back on, so say so instead of a bare "denied".
            val canAskAgain = ActivityCompat.shouldShowRequestPermissionRationale(this, Manifest.permission.RECORD_AUDIO)
            val deniedBefore = Prefs.asked(this, "mic")
            if (grantResults.isNotEmpty()) Prefs.setAsked(this, "mic")
            voiceResult(
                error(
                    if (!canAskAgain && deniedBefore) "the mic is off for Max. Turn it on in Settings > Apps > Max > Permissions"
                    else "mic permission denied"
                )
            )
            return
        }
        when {
            // the dialog took the touch, so the button was already let go: the mic works now, just not this time
            released -> voiceResult(error("the mic is ready now. Hold the button again to talk"))
            !recorder.start() -> voiceResult(error("couldn't start the mic"))
        }
    }

    // ---- lifecycle

    override fun onResume() {
        super.onResume()
        if (::web.isInitialized && !webGone) {
            web.onResume()
            web.evaluateJavascript("window.maxAppResumed && window.maxAppResumed()", null)
        }
    }

    override fun onPause() {
        if (::web.isInitialized) {
            if (recorder.isRecording) {
                val rec = recorder
                MIC.execute { rec.stop()?.delete() }
                voiceResult(error("stopped: the app went to the background"))
            }
            if (!webGone) web.onPause()
        }
        super.onPause()
    }

    override fun onDestroy() {
        if (::web.isInitialized && !webGone) {
            if (bridgeV2) {
                WebViewCompat.removeWebMessageListener(web, MaxBridge.NAME)
            } else {
                web.removeJavascriptInterface(MaxBridge.NAME)
            }
            web.stopLoading()
            web.destroy()
        }
        // MIC / NET are shared by the whole app and never shut down: a stop or upload queued just before
        // this point still finishes (and its result is dropped), instead of throwing.
        super.onDestroy()
    }

    companion object {
        private const val REQ_MIC = 1
        private const val REQ_NOTIFICATIONS = 2

        /** Stopping the mic (quick). Separate from NET so letting go always stops recording at once. */
        private val MIC: ExecutorService = Executors.newSingleThreadExecutor()

        /** Uploads (can take up to two minutes). */
        private val NET: ExecutorService = Executors.newSingleThreadExecutor()
    }
}
