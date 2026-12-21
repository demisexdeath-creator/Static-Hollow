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
    private var mainFrameFailed = false
    private var webGone = false
    private val io: ExecutorService = Executors.newSingleThreadExecutor()
    private val recorder by lazy { Recorder(cacheDir) }

    // the mic permission dialog can still be open when the page says "stop recording"
    private var waitingForMicPermission = false
    private var stoppedWhileWaiting = false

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
        findViewById<TextView>(R.id.offline_body).text = getString(R.string.offline_body) + "\n\n" + address
        findViewById<Button>(R.id.retry).setOnClickListener { loadHome() }
        findViewById<Button>(R.id.change_address).setOnClickListener { openSetup(offline = true) }
        setUpWebView()

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (offline.visibility != View.VISIBLE && web.canGoBack()) {
                    web.goBack()
                } else {
                    isEnabled = false
                    onBackPressedDispatcher.onBackPressed()
                }
            }
        })

        Notify.ensureChannels(this)
        Reminders.armSync(this)
        askForNotifications()
        loadHome()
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
        web.addJavascriptInterface(MaxBridge(this), "MaxPhone")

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

    private fun isPc(uri: Uri): Boolean {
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
        offline.visibility = View.GONE
        web.visibility = View.VISIBLE
        web.loadUrl(url)
    }

    private fun showWeb() {
        offline.visibility = View.GONE
        web.visibility = View.VISIBLE
    }

    private fun showOffline() {
        web.visibility = View.INVISIBLE
        offline.visibility = View.VISIBLE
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

    private fun askForNotifications() {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED &&
            !Prefs.asked(this, "notifications")
        ) {
            Prefs.setAsked(this, "notifications")
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIFICATIONS)
        }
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
        io.execute {
            val file = recorder.stop()
            if (file == null) voiceResult("{\"text\":\"\"}") else upload(file, sendAudio)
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
            if (!isFinishing && ::web.isInitialized && !webGone) {
                web.evaluateJavascript(
                    "window.maxVoiceResult && window.maxVoiceResult(" + JSONObject.quote(json) + ")", null
                )
            }
        }
    }

    @Deprecated("Still the simplest way to hear back from requestPermissions in an AppCompatActivity")
    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != REQ_MIC) return
        val granted = grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED
        val released = stoppedWhileWaiting
        waitingForMicPermission = false
        stoppedWhileWaiting = false
        when {
            !granted -> voiceResult(error("mic permission denied"))
            released -> voiceResult(error("Mic ready. Hold the button again to talk."))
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
                io.execute { recorder.stop()?.delete() }
                voiceResult(error("stopped: the app went to the background"))
            }
            if (!webGone) web.onPause()
        }
        super.onPause()
    }

    override fun onDestroy() {
        if (::web.isInitialized && !webGone) {
            web.removeJavascriptInterface("MaxPhone")
            web.stopLoading()
            web.destroy()
        }
        io.shutdown()
        super.onDestroy()
    }

    companion object {
        private const val REQ_MIC = 1
        private const val REQ_NOTIFICATIONS = 2
    }
}
